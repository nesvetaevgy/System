import { PeppaDock } from './components/navigation/Peppa'
import { useMemo, useState } from 'react'
import Navigation from './components/navigation/Navigation'
import Desktop from './components/desktop/Desktop'
import { DiaryProvider, Review } from './components/dnevnik/Dnevnik'
import { useStoredSelection } from './hooks/useStoredSelection'
import { periodFor, schoolYear } from './journalSelectors'
import { useJournal } from './useJournal'
import './App.css'
import { CatalogProvider } from './components/catalog/Catalog'

export default function App() {
    const [dock, setDock] = useState<HTMLDivElement | null>(null)
    const { allSubjects, allClasses, allLessons } = useJournal()
    const [selectedSubjectPk, setSelectedSubjectPk] = useStoredSelection(
        'selectedSubjectPk',
        allSubjects.map(subject => subject.pk),
    )
    const subject = allSubjects.find(item => item.pk === selectedSubjectPk)
    const classIds = subject?.fields.classes_pk ?? []
    const availableClasses = allClasses.filter(item => classIds.includes(item.pk))
    const [selectedClassPk, setSelectedClassPk] = useStoredSelection(
        'selectedClassPk',
        availableClasses.map(item => item.pk),
    )
    const [selectedQuarter, setSelectedQuarter] = useStoredSelection<number>('selectedQuarter', [1, 2, 3, 4])
    const group = availableClasses.find(item => item.pk === selectedClassPk)
    const period = periodFor(group?.fields.title ?? '', selectedQuarter)
    const years = useMemo(() => {
        const choices = new Set(allLessons.map(lesson => schoolYear(lesson.fields.date)))
        choices.add(schoolYear(new Date()))
        return Array.from(choices).sort((a, b) => b - a)
    }, [allLessons])
    const [year, setYear] = useStoredSelection('schoolYear', years)

    return <DiaryProvider subjectPk={selectedSubjectPk} classPk={selectedClassPk} year={year} period={period}>
        <CatalogProvider group={selectedClassPk} subject={selectedSubjectPk}
            selectGroup={setSelectedClassPk} selectSubject={setSelectedSubjectPk}>
        <PeppaDock.Provider value={{ dock, setDock }}>
        <div id="app">
            <Navigation
                year={year}
                years={years}
                setYear={setYear}
                period={period}
                allSubjects={allSubjects}
                selectedSubjectPk={selectedSubjectPk}
                setSelectedSubjectPk={setSelectedSubjectPk}
                allClasses={availableClasses}
                selectedClassPk={selectedClassPk}
                setSelectedClassPk={setSelectedClassPk}
                selectedQuarter={selectedQuarter}
                setSelectedQuarter={setSelectedQuarter}
            />
            <Review />
            <main id="app-wrapper">
                <Desktop
                    year={year}
                    setYear={setYear}
                    period={period}
                    subject={subject?.fields.title ?? ''}
                    setSelectedClassPk={setSelectedClassPk}
                    selectedSubjectPk={selectedSubjectPk}
                    selectedClassPk={selectedClassPk}
                    setSelectedQuarter={setSelectedQuarter}
                    selectedQuarter={selectedQuarter}
                />
            </main>
        </div>
        </PeppaDock.Provider>
        </CatalogProvider>
    </DiaryProvider>
}
